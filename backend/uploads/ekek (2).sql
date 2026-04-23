-- phpMyAdmin SQL Dump
-- version 5.2.1
-- https://www.phpmyadmin.net/
--
-- Host: 127.0.0.1
-- Generation Time: Dec 06, 2024 at 09:00 AM
-- Server version: 10.4.32-MariaDB
-- PHP Version: 8.0.30

SET SQL_MODE = "NO_AUTO_VALUE_ON_ZERO";
START TRANSACTION;
SET time_zone = "+00:00";


/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;

--
-- Database: `ekek`
--

-- --------------------------------------------------------

--
-- Table structure for table `customer`
--

CREATE TABLE `customer` (
  `custno` mediumint(9) NOT NULL,
  `custname` varchar(100) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Dumping data for table `customer`
--

INSERT INTO `customer` (`custno`, `custname`) VALUES
(5, 'Mike Acosta'),
(6, 'JM');

-- --------------------------------------------------------

--
-- Table structure for table `reservation`
--

CREATE TABLE `reservation` (
  `reserveno` mediumint(9) NOT NULL,
  `d8` date NOT NULL,
  `custid` mediumint(9) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Dumping data for table `reservation`
--

INSERT INTO `reservation` (`reserveno`, `d8`, `custid`) VALUES
(1, '2024-12-05', 6),
(2, '2024-12-12', 5),
(3, '2024-12-06', 5),
(4, '2024-12-06', 6),
(5, '2024-12-11', 6),
(6, '2024-12-06', 5),
(7, '2024-12-06', 5),
(8, '2024-12-06', 5);

-- --------------------------------------------------------

--
-- Table structure for table `reservation_details`
--

CREATE TABLE `reservation_details` (
  `transno` mediumint(9) NOT NULL,
  `reserveno` mediumint(9) NOT NULL,
  `roomno` mediumint(9) NOT NULL,
  `price` double(10,2) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Dumping data for table `reservation_details`
--

INSERT INTO `reservation_details` (`transno`, `reserveno`, `roomno`, `price`) VALUES
(41, 3, 3, 1500.00),
(42, 4, 4, 500.00),
(43, 4, 1, 2500.00),
(44, 4, 3, 1500.00),
(46, 5, 1, 2500.00),
(47, 6, 1, 2500.00),
(48, 6, 3, 1500.00),
(50, 7, 1, 2500.00),
(51, 8, 1, 2500.00),
(52, 8, 3, 1500.00),
(53, 8, 3, 1500.00),
(54, 8, 3, 1500.00),
(55, 8, 3, 1500.00),
(56, 8, 3, 1500.00),
(57, 8, 3, 1500.00);

-- --------------------------------------------------------

--
-- Table structure for table `room`
--

CREATE TABLE `room` (
  `roomno` mediumint(9) NOT NULL,
  `roomdsc` varchar(100) NOT NULL,
  `price` double(10,2) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Dumping data for table `room`
--

INSERT INTO `room` (`roomno`, `roomdsc`, `price`) VALUES
(1, 'Room1', 2500.00),
(2, 'Room2', 1000.00),
(3, 'Room3', 1500.00),
(4, 'Room4', 500.00);

--
-- Indexes for dumped tables
--

--
-- Indexes for table `customer`
--
ALTER TABLE `customer`
  ADD PRIMARY KEY (`custno`);

--
-- Indexes for table `reservation`
--
ALTER TABLE `reservation`
  ADD PRIMARY KEY (`reserveno`),
  ADD KEY `trdasfdsa` (`custid`);

--
-- Indexes for table `reservation_details`
--
ALTER TABLE `reservation_details`
  ADD PRIMARY KEY (`transno`),
  ADD KEY `fdasgfsa` (`reserveno`),
  ADD KEY `jhgfdsddvghg` (`roomno`);

--
-- Indexes for table `room`
--
ALTER TABLE `room`
  ADD PRIMARY KEY (`roomno`);

--
-- AUTO_INCREMENT for dumped tables
--

--
-- AUTO_INCREMENT for table `customer`
--
ALTER TABLE `customer`
  MODIFY `custno` mediumint(9) NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=7;

--
-- AUTO_INCREMENT for table `reservation_details`
--
ALTER TABLE `reservation_details`
  MODIFY `transno` mediumint(9) NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=58;

--
-- AUTO_INCREMENT for table `room`
--
ALTER TABLE `room`
  MODIFY `roomno` mediumint(9) NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=5;

--
-- Constraints for dumped tables
--

--
-- Constraints for table `reservation`
--
ALTER TABLE `reservation`
  ADD CONSTRAINT `trdasfdsa` FOREIGN KEY (`custid`) REFERENCES `customer` (`custno`) ON DELETE CASCADE ON UPDATE CASCADE;

--
-- Constraints for table `reservation_details`
--
ALTER TABLE `reservation_details`
  ADD CONSTRAINT `fdasgfsa` FOREIGN KEY (`reserveno`) REFERENCES `reservation` (`reserveno`) ON DELETE CASCADE ON UPDATE CASCADE,
  ADD CONSTRAINT `jhgfdsddvghg` FOREIGN KEY (`roomno`) REFERENCES `room` (`roomno`) ON DELETE CASCADE ON UPDATE CASCADE;
COMMIT;

/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
